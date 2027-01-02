import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { legalMetadata } from "@/components/privacy/legal-metadata";

export const metadata: Metadata = {
  ...legalMetadata("it", COOKIE_TEXTS.it, cookiesPath("it")),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Cookie Policy",
  alternates: { canonical: "https://balizero.com/it/cookies" },
  robots: { index: false, follow: false },
};

export default function ItalianCookiePage() {
  return <CookiePolicy locale="it" />;
}
