import type { Author } from "./types";

const EXA_PREFIX_RE = /^\s*Exa\s*:\s*/i;
const RECOGNIZED_BALI_ZERO_AUTHOR_NAMES = new Set([
  "bali zero research team",
  "bali zero editorial",
  "bali zero editorial team",
  "bali zero team",
  "zantara ai",
]);
const EXA_MARKDOWN_LINK_RE = /\[Exa:\s*([^\]]+)\]\((https?:\/\/[^\s)]+)\)/gi;
const BARE_EXA_LINE_RE = /^[ \t]*(?:>\s*)?Exa:\s*(https?:\/\/\S+|[^\n]+)$/gim;
const BOLD_HEADING_BOTH_RE = /^(\s*)\*\*(\#{2,6}\s+[^\n]+?)\*\*\s*$/gm;
const BOLD_HEADING_OPEN_RE = /^(\s*)\*\*(\#{2,6}\s+[^\n]+)$/gm;
const LEADING_MARKDOWN_SECTION_RE =
  /^\s*#{1,6}\s+(?:(?:The\s+)?Facts|I\s+fatti|Fakta(?:-Fakta)?|Les\s+faits|Факты|TL;DR)(?=\s|[:—–-]|$)\s*[:—–-]?\s*/i;

export const BALI_ZERO_EDITORIAL_AUTHOR: Author = {
  id: "bali-zero-editorial",
  name: "Bali Zero Editorial",
  avatar: "/static/zantara-avatar.png",
  role: "Regulatory Research Team",
  isAI: false,
};

/**
 * Normalize an article author record at read/render boundaries so internal
 * scraper markers (e.g. `"Exa: domain.com"`) never surface in UI or JSON-LD.
 */
export function sanitizeArticleAuthor(rawAuthor: unknown): Author {
  // Preserve explicit `null` from malformed frontmatter so `isRenderablePin` keeps rejecting it.
  if (rawAuthor === null) {
    return null as unknown as Author;
  }

  if (typeof rawAuthor === "string") {
    const trimmed = rawAuthor.trim();
    if (
      !trimmed ||
      EXA_PREFIX_RE.test(trimmed) ||
      !RECOGNIZED_BALI_ZERO_AUTHOR_NAMES.has(trimmed.toLowerCase())
    ) {
      return { ...BALI_ZERO_EDITORIAL_AUTHOR };
    }
    return {
      ...BALI_ZERO_EDITORIAL_AUTHOR,
      id: trimmed.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "author",
      name: trimmed,
    };
  }

  if (typeof rawAuthor === "object") {
    const record = rawAuthor as Partial<Author>;
    if (typeof record.name === "string" && EXA_PREFIX_RE.test(record.name)) {
      return { ...BALI_ZERO_EDITORIAL_AUTHOR };
    }
    return rawAuthor as Author;
  }

  return {
    id: "zantara-ai",
    name: "Zantara AI",
    avatar: "/static/zantara-avatar.png",
    role: "AI Research Assistant",
    isAI: true,
  };
}

/**
 * Strip leaked internal `Exa:` search-tool markers from markdown citations and
 * repair malformed `**## Heading` markdown artifacts at parser/render time.
 */
export function sanitizeArticleMarkdown(markdown: string): string {
  if (!markdown) return "";
  return markdown
    .replace(EXA_MARKDOWN_LINK_RE, "[$1]($2)")
    .replace(BARE_EXA_LINE_RE, "")
    .replace(BOLD_HEADING_BOTH_RE, "$1$2")
    .replace(BOLD_HEADING_OPEN_RE, "$1$2");
}

/** Strip internal `Exa:` prefixes and leaked leading section headings from summary/excerpt strings. */
export function sanitizeArticleSummary(text: string): string {
  if (!text) return "";
  return text
    .replace(EXA_MARKDOWN_LINK_RE, "$1")
    .replace(/\bExa:\s*/gi, "")
    .replace(LEADING_MARKDOWN_SECTION_RE, "")
    .replace(/\s+/g, " ")
    .trim();
}
