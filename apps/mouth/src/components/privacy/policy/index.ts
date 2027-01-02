import type { Metadata } from "next";

import type { Locale } from "@/i18n/types";
import { en } from "./en";
import { fr } from "./fr";
import { id } from "./id";
import { it } from "./it";
import { ru } from "./ru";
import type { Policy } from "./types";

export const POLICIES: Record<Locale, Policy> = { en, id, it, ru, fr };

export const policyPath = (locale: Locale) =>
  locale === "en" ? "/privacy" : `/${locale}/privacy`;

const url = (locale: Locale) => `https://balizero.com${policyPath(locale)}`;

/** The same page in each language, for search engines. */
export const POLICY_ALTERNATES = {
  en: url("en"),
  id: url("id"),
  it: url("it"),
  ru: url("ru"),
  fr: url("fr"),
  "x-default": url("en"),
};

const OG_LOCALE: Record<Locale, string> = {
  en: "en_US",
  id: "id_ID",
  it: "it_IT",
  ru: "ru_RU",
  fr: "fr_FR",
};

/** Said for each language: what a page leaves out, Next.js takes from the English home page. */
export function policyMetadata(locale: Locale): Metadata {
  const { title, description } = POLICIES[locale];
  const named = { title: `${title} | Bali Zero`, description };
  return {
    title,
    description,
    openGraph: {
      ...named,
      url: url(locale),
      siteName: "Bali Zero",
      locale: OG_LOCALE[locale],
      type: "website",
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630 }],
    },
    twitter: {
      ...named,
      card: "summary_large_image",
      site: "@balizero",
      creator: "@balizero",
    },
  };
}
