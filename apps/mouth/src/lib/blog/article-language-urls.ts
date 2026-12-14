import type { Locale } from "@/i18n/types";

export type ArticleBodyLinks = {
  locale: Locale;
  targets: Record<string, string>;
};

/** Change only rendered anchors, leaving Markdown examples and code intact. */
export function articleBodyHref(
  href: string | undefined,
  links?: ArticleBodyLinks,
) {
  if (!links || !href) return href;
  const parts = /^([^?#]+)(\?[^#]*)?(#.*)?$/.exec(href);
  if (!parts) return href;
  const [, path, query = "", hash = ""] = parts;
  if (
    !Object.prototype.hasOwnProperty.call(links.targets, path) ||
    new URLSearchParams(query).has("lang")
  ) {
    return href;
  }
  // Keep the original query encoding, including repeated keys and %20.
  return `${links.targets[path]}${query ? query + "&" : "?"}lang=${links.locale}${hash}`;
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
  const path = `https://balizero.com/${encodeURIComponent(category)}/${encodeURIComponent(slug)}`;
  return locale === "en" ? path : `${path}?lang=${encodeURIComponent(locale)}`;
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
