import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { legalMetadata } from "@/components/privacy/legal-metadata";

export const metadata: Metadata = {
  ...legalMetadata("fr", COOKIE_TEXTS.fr, cookiesPath("fr")),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Politique de cookies",
  alternates: { canonical: "https://balizero.com/fr/cookies" },
  robots: { index: false, follow: false },
};

export default function FrenchCookiePage() {
  return <CookiePolicy locale="fr" />;
}
