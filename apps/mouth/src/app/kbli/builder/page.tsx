import type { Metadata } from "next";
import { KBLIBuilderCTA } from "./_components/KBLIBuilderCTA";
import { KBLIBreadcrumbJsonLd } from "@/components/kbli/KBLIStructuredData";

const BUILDER_TITLE = "KBLI Builder — Structure KBLI Codes for Your PT PMA";
const BUILDER_DESCRIPTION =
  "Setting up a PT PMA in Bali or across Indonesia? Structure compatible primary and secondary KBLI 2025 codes aligned with foreign investment and OSS licensing rules.";

export const metadata: Metadata = {
  title: BUILDER_TITLE,
  description: BUILDER_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/kbli/builder",
  },
  openGraph: {
    title: `${BUILDER_TITLE} | Bali Zero`,
    description: BUILDER_DESCRIPTION,
    url: "https://balizero.com/kbli/builder",
    siteName: "Bali Zero",
    type: "website",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "KBLI 2025 Builder — Bali Zero",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: `${BUILDER_TITLE} | Bali Zero`,
    description: BUILDER_DESCRIPTION,
    images: ["/static/og-image.jpg"],
  },
};

export default function KBLIBuilderPage() {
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
          { name: "KBLI Builder", url: "https://balizero.com/kbli/builder" },
        ]}
      />
      <KBLIBuilderCTA />
    </main>
  );
}
