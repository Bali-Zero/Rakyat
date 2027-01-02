import type { Metadata } from "next";

import type { Locale } from "@/i18n/types";

const OG_LOCALE: Record<Locale, string> = {
  en: "en_US",
  id: "id_ID",
  it: "it_IT",
  ru: "ru_RU",
  fr: "fr_FR",
};

/** Said for each language: what a page leaves out, Next.js takes from the English home page. */
export function legalMetadata(
  locale: Locale,
  { title, description }: { title: string; description: string },
  path: string,
): Metadata {
  const named = { title: `${title} | Bali Zero`, description };
  return {
    title,
    description,
    openGraph: {
      ...named,
      url: `https://balizero.com${path}`,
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
