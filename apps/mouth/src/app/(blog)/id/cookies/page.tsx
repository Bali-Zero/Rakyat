import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS } from "@/components/privacy/cookies/texts";

export const metadata: Metadata = {
  title: COOKIE_TEXTS.id.title,
  // Self-canonical, and written here: app/metadata-canonical.test.ts reads this file.
  alternates: { canonical: "https://balizero.com/id/cookies" },
  robots: { index: false, follow: false },
};

export default function IndonesianCookiePage() {
  return <CookiePolicy locale="id" />;
}
