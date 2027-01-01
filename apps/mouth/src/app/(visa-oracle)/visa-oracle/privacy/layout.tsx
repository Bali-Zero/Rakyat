import type { Metadata } from "next";

// Deliberately noindex, set explicitly (not inherited from ../layout.tsx):
// `/visa-oracle` itself is publicly indexed (2027-01-01 ratification), while
// this policy page is legal boilerplate with no search intent to serve
// (paralleling `/visa/privacy`). Setting robots explicitly ensures it stays
// out of search indexes independently of the parent layout, and lets
// layout.test.tsx pin it directly.
export const metadata: Metadata = {
  title: "Visa Oracle Privacy Policy",
  description:
    "How Visa Oracle processes, retains, and deletes evaluation data and optional handoff consent.",
  alternates: { canonical: "https://balizero.com/visa-oracle/privacy" },
  robots: { index: false, follow: false },
};

export default function VisaOraclePrivacyLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return children;
}
