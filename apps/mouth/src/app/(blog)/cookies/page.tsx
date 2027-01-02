import type { Metadata } from "next";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS } from "@/components/privacy/cookies/texts";

export const metadata: Metadata = {
  title: COOKIE_TEXTS.en.title,
  // Self-canonical, and written here: app/metadata-canonical.test.ts reads this file.
  alternates: { canonical: "https://balizero.com/cookies" },
  robots: { index: false, follow: false },
};

export default function CookiePage() {
  return <CookiePolicy locale="en" />;
}
