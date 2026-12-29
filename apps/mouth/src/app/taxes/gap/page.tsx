import { type ReactElement } from "react";
import type { Metadata } from "next";
import { ServiceVideoBriefings } from "@/components/video/ServiceVideoBriefings";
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
      <TaxGapCTA />
      <div className="max-w-5xl mx-auto px-6">
        <ServiceVideoBriefings
          variant="inline"
          slugs={[
            "coretax-residency-check",
            "tax-penalty-relief-principal-psa",
            "bali-sublease-yellow-zone-pbjt-traps",
          ]}
        />
      </div>
    </main>
  );
}
