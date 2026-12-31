import { type ReactElement } from "react";
import type { Metadata } from "next";
import { BreadcrumbJsonLd } from "@/components/seo";
import { TaxGapCTA } from "./_components/TaxGapCTA";

export const metadata: Metadata = {
  title: "Tax Gap Analysis — Periksa & Optimalkan Pajak Bisnis Anda",
  description:
    "Evaluasi kepatuhan pajak dan temukan potensi penghematan serta risiko pajak PT PMA Anda di Indonesia dengan analisis Tax Gap dari Bali Zero.",
  alternates: {
    canonical: "https://balizero.com/taxes/gap",
  },
  openGraph: {
    title:
      "Tax Gap Analysis — Periksa & Optimalkan Pajak Bisnis Anda | Bali Zero",
    description:
      "Evaluasi kepatuhan pajak dan temukan potensi penghematan serta risiko pajak PT PMA Anda di Indonesia dengan analisis Tax Gap dari Bali Zero.",
    url: "https://balizero.com/taxes/gap",
    siteName: "Bali Zero",
    type: "website",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "Bali Zero Tax Gap Analysis",
      },
    ],
  },
};

export default function TaxGapPage(): ReactElement {
  return (
    <main
      style={{
        background: "var(--surface-base)",
        color: "var(--text-primary)",
        minHeight: "100vh",
      }}
    >
      <BreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: "Taxes", url: "https://balizero.com/taxes" },
          { name: "Tax Gap Analysis", url: "https://balizero.com/taxes/gap" },
        ]}
      />
      <TaxGapCTA />
    </main>
  );
}
