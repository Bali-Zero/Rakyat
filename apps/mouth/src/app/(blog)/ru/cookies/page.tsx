import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { legalMetadata } from "@/components/privacy/legal-metadata";

export const metadata: Metadata = {
  ...legalMetadata("ru", COOKIE_TEXTS.ru, cookiesPath("ru")),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Политика cookie",
  alternates: { canonical: "https://balizero.com/ru/cookies" },
  robots: { index: false, follow: false },
};

export default function RussianCookiePage() {
  return <CookiePolicy locale="ru" />;
}
