import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { legalMetadata } from "@/components/privacy/legal-metadata";

export const metadata: Metadata = {
  ...legalMetadata("id", COOKIE_TEXTS.id, cookiesPath("id")),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Kebijakan Cookie",
  alternates: { canonical: "https://balizero.com/id/cookies" },
  robots: { index: false, follow: false },
};

export default function IndonesianCookiePage() {
  return <CookiePolicy locale="id" />;
}
