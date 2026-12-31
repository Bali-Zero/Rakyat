"use client";

import * as React from "react";
import { DEFAULT_LOCALE, type Locale } from "./types";
import { LANG_OWNER_ATTR, LANG_OWNER_CONTENT } from "./content-locale";
import { useOptionalTranslation } from "./index";

/**
 * Tracks the currently active ContentLangSync effect so an unmounting route
 * never clobbers `<html lang>` or `data-lang-owner` after a newly mounted
 * localized route has already claimed ownership.
 */
let activeSyncToken: symbol | null = null;

/**
 * Keeps `<html lang>` equal to the language the SERVER served for this page's
 * content, and holds ownership of the attribute for as long as such a page is
 * mounted (see content-locale.ts for why the I18nProvider must yield).
 *
 * It re-runs on every locale change, so a client-side navigation between two
 * articles in different languages re-declares correctly. On unmount it
 * releases ownership and restores `<html lang>` to the active I18nProvider
 * UI locale (or DEFAULT_LOCALE when no provider is mounted), so navigating
 * from a localized hub or article to an ordinary English page never leaves
 * the document labelled with the previous route's language.
 *
 * This runs at hydration, not at parse: the server-rendered HTML still carries
 * the root layout's `lang="en"`. See content-locale.ts for why that residual
 * is not closed here.
 */
export function ContentLangSync({ locale }: { locale: Locale }) {
  const i18n = useOptionalTranslation();
  const fallbackLocaleRef = React.useRef<Locale>(
    i18n?.locale ?? DEFAULT_LOCALE,
  );
  fallbackLocaleRef.current = i18n?.locale ?? DEFAULT_LOCALE;

  React.useEffect(() => {
    const el = document.documentElement;
    const token = Symbol("content-lang-sync");
    activeSyncToken = token;
    el.lang = locale;
    el.setAttribute(LANG_OWNER_ATTR, LANG_OWNER_CONTENT);
    return () => {
      if (activeSyncToken !== token) return;
      activeSyncToken = null;
      el.removeAttribute(LANG_OWNER_ATTR);
      el.lang = fallbackLocaleRef.current;
    };
  }, [locale]);

  return null;
}
