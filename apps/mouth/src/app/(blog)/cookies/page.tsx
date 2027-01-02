import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { legalMetadata } from "@/components/privacy/legal-metadata";

export const metadata: Metadata = {
  ...legalMetadata("en", COOKIE_TEXTS.en, cookiesPath("en")),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Cookie Policy",
  alternates: { canonical: "https://balizero.com/cookies" },
  robots: { index: false, follow: false },
};

export default function CookiePage() {
  return <CookiePolicy locale="en" />;
}
