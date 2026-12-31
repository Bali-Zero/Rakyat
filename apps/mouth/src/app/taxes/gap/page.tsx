import { type ReactElement } from "react";
import type { Metadata } from "next";
import { BreadcrumbJsonLd } from "@/components/seo";
import { TaxGapCTA } from "./_components/TaxGapCTA";

const TAX_GAP_OG_TITLE =
  "Tax Gap Analysis — Periksa & Optimalkan Pajak Bisnis Anda | Bali Zero";
const TAX_GAP_DESCRIPTION =
  "Evaluasi kepatuhan pajak dan temukan potensi penghematan serta risiko pajak PT PMA Anda di Indonesia dengan analisis Tax Gap dari Bali Zero.";

export const metadata: Metadata = {
  title: "Tax Gap Analysis — Periksa & Optimalkan Pajak Bisnis Anda",
  description: TAX_GAP_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/taxes/gap",
  },
  openGraph: {
    title: TAX_GAP_OG_TITLE,
    description: TAX_GAP_DESCRIPTION,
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
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: TAX_GAP_OG_TITLE,
    description: TAX_GAP_DESCRIPTION,
    images: ["/static/og-image.jpg"],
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
