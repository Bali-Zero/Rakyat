import type { ReactNode } from "react";

import { ContentLangSync } from "@/i18n/ContentLangSync";
import { LOCALE_NAMES, LOCALES, type Locale } from "@/i18n/types";

/** **bold** and [links](/path), and nothing else. */
export function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/).map((part, i) => {
    const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part);
    if (link)
      return (
        <a
          key={i}
          href={link[2]}
          className="underline"
          style={{ color: "var(--r19-copper)" }}
        >
          {link[1]}
        </a>
      );
    return part.startsWith("**") ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    );
  });
}

const LANGUAGES: Record<Locale, string> = {
  en: "Languages",
  id: "Bahasa",
  it: "Lingue",
  ru: "Языки",
  fr: "Langues",
};
export const INK = { color: "var(--text-primary)" };
export const RULE = "1px solid var(--border-subtle)";

/** What the legal pages share: the look, the title and the same page in each language. */
export function LegalPage({
  locale,
  eyebrow,
  title,
  updated,
  path,
  children,
}: {
  locale: Locale;
  eyebrow: string;
  title: string;
  updated: string;
  path: (locale: Locale) => string;
  children: ReactNode;
}) {
  return (
    <div
      lang={locale}
      className="max-w-3xl mx-auto"
      style={{
        padding:
          "clamp(56px, 7vw, 96px) clamp(24px, 4vw, 40px) clamp(48px, 6vw, 80px)",
        fontVariantLigatures: "none",
      }}
    >
      <ContentLangSync locale={locale} />
      <header className="mb-10">
        <div
          className="text-[11px] font-semibold uppercase tracking-[0.28em] mb-4"
          style={{ color: "var(--r19-copper)" }}
        >
          {eyebrow}
        </div>
        <h1
          className="font-extrabold tracking-tight mb-3"
          style={{
            ...INK,
            fontSize: "clamp(30px, 4.5vw, 52px)",
            lineHeight: 1.08,
          }}
        >
          {title}
        </h1>
        <p className="text-sm" style={{ color: "var(--text-tertiary)" }}>
          {updated}
        </p>
        <nav aria-label={LANGUAGES[locale]} className="mt-4 text-sm">
          <ul className="flex flex-wrap gap-x-5">
            {/* All of them, unlike the menu of the site: everybody may read this page in full. */}
            {LOCALES.map((other) => (
              <li key={other}>
                <a
                  href={path(other)}
                  lang={other}
                  hrefLang={other}
                  aria-current={other === locale ? "page" : undefined}
                  className={`inline-flex min-h-11 items-center ${other === locale ? "font-bold" : "underline"}`}
                >
                  {LOCALE_NAMES[other]}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <div style={{ color: "var(--text-secondary)", maxWidth: "72ch" }}>
        {children}
      </div>
    </div>
  );
}
