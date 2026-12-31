import type { Metadata } from "next";
import { KBLIDecoderCTA } from "./_components/KBLIDecoderCTA";
import { KBLIBreadcrumbJsonLd } from "@/components/kbli/KBLIStructuredData";

const DECODER_TITLE = "KBLI Decoder — Find Your Business Classification Code";
const DECODER_DESCRIPTION =
  "Not sure which KBLI 2025 code fits your business activity? Map your planned operations to verified Indonesian KBLI 2025 classifications and PT PMA eligibility rules.";

export const metadata: Metadata = {
  title: DECODER_TITLE,
  description: DECODER_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/kbli/decoder",
  },
  openGraph: {
    title: `${DECODER_TITLE} | Bali Zero`,
    description: DECODER_DESCRIPTION,
    url: "https://balizero.com/kbli/decoder",
    siteName: "Bali Zero",
    type: "website",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "KBLI 2025 Decoder — Bali Zero",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: `${DECODER_TITLE} | Bali Zero`,
    description: DECODER_DESCRIPTION,
    images: ["/static/og-image.jpg"],
  },
};

export default function KBLIDecoderPage() {
  return (
    <main
      style={{
        background: "var(--surface-base)",
        color: "var(--text-primary)",
        minHeight: "100vh",
      }}
    >
      <KBLIBreadcrumbJsonLd
        items={[
          { name: "KBLI Navigator", url: "https://balizero.com/kbli" },
          { name: "KBLI Decoder", url: "https://balizero.com/kbli/decoder" },
        ]}
      />
      <KBLIDecoderCTA />
    </main>
  );
}
