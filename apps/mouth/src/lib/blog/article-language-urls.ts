import type { Locale } from "@/i18n/types";

/** Heading IDs are part of the public URL. Keep the original Latin spelling
 * while retaining Cyrillic text and giving repeated titles distinct targets. */
export function articleHeadingId(text: string): string {
  const id = text
    .toLowerCase()
    .replace(/[^a-z0-9\p{Script=Cyrillic}\s-]/gu, "")
    .replace(/\s+/g, "-");
  return /[^-]/.test(id) ? id : "section";
}

export function articleHeadings(content: string) {
  const taken = new Set<string>();
  const headings: { id: string; text: string; level: number; line: number }[] =
    [];
  let fence = "";
  for (const [i, line] of content.split(/\r?\n/).entries()) {
    const marker = /^ {0,3}(\x60{3,}|~{3,})/.exec(line)?.[1];
    if (fence) {
      if (marker?.startsWith(fence) && line.trim() === marker) fence = "";
      continue;
    }
    if (marker) {
      fence = marker;
      continue;
    }
    const match = /^ {0,3}(#{2,4})[ \t]+(.+)$/.exec(line);
    if (!match) continue;
    const text = match[2].trim();
    const stem = articleHeadingId(text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1"));
    let id = stem;
    for (let n = 2; taken.has(id); n++) id = stem + "-" + n;
    taken.add(id);
    headings.push({ id, text, level: match[1].length, line: i + 1 });
  }
  return headings;
}

// The parser supplies the original line, so formatting and repeated titles
// receive exactly the same ID in server MDX and in the Markdown fallback.
export function remarkArticleAnchors() {
  return (tree: import("mdast").Root, file: { value: string | Uint8Array }) => {
    const byLine = new Map(
      articleHeadings(String(file.value)).map((h) => [h.line, h.id]),
    );
    for (const node of tree.children) {
      if (node.type !== "heading" || !node.position) continue;
      const id = byLine.get(node.position.start.line);
      if (!id) continue;
      node.data ??= {};
      node.data.hProperties = { ...node.data.hProperties, id };
    }
  };
}

export type ArticleBodyLinks = {
  locale: Locale;
  targets: Record<string, string>;
  exact?: Record<string, string>;
};

/** Change only rendered anchors, leaving Markdown examples and code intact. */
export function articleBodyHref(
  href: string | undefined,
  links?: ArticleBodyLinks,
) {
  if (!links || !href) return href;
  if (links.exact && Object.prototype.hasOwnProperty.call(links.exact, href))
    return links.exact[href];
  const parts = /^([^?#]+)(\?[^#]*)?(#.*)?$/.exec(href);
  if (!parts) return href;
  const [, path, query = "", hash = ""] = parts;
  if (!Object.prototype.hasOwnProperty.call(links.targets, path)) {
    return href;
  }
  let nextQuery = query;
  if (query) {
    const params = new URLSearchParams(query);
    if (params.has("lang")) {
      const langValues = params.getAll("lang");
      if (
        links.locale === "en" ||
        langValues.length === 0 ||
        !langValues.every((value) => value === links.locale)
      ) {
        return href;
      }
      const kept = query
        .slice(1)
        .split("&")
        .filter((segment) => {
          if (!segment) return false;
          const rawKey = segment.split("=", 1)[0];
          try {
            return decodeURIComponent(rawKey.replace(/\+/g, " ")) !== "lang";
          } catch {
            return true;
          }
        });
      nextQuery = kept.length ? `?${kept.join("&")}` : "";
    }
  }
  const target = links.targets[path];
  if (links.locale === "en") return `${target}${nextQuery}${hash}`;
  const prefix = `/${links.locale}`;
  const localized = target.startsWith("https://balizero.com/")
    ? `https://balizero.com${prefix}${target.slice("https://balizero.com".length)}`
    : `${prefix}${target}`;
  return `${localized}${nextQuery}${hash}`;
}

export const articleOgLocales: Record<Locale, string> = {
  en: "en_US",
  id: "id_ID",
  it: "it_IT",
  ru: "ru_RU",
  fr: "fr_FR",
};

export function articleLanguageUrl(
  category: string,
  slug: string,
  locale = "en",
) {
  const path = `/${encodeURIComponent(category)}/${encodeURIComponent(slug)}`;
  if (locale === "en") return `https://balizero.com${path}`;
  return `https://balizero.com/${encodeURIComponent(locale)}${path}`;
}

export function articleLanguageAlternates(
  category: string,
  slug: string,
  locales: readonly string[],
): Record<string, string> {
  const languages = Object.fromEntries(
    locales.map((locale) => [
      locale,
      articleLanguageUrl(category, slug, locale),
    ]),
  );
  if (languages.en) languages["x-default"] = languages.en;
  return languages;
}
