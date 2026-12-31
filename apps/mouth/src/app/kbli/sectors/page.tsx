import type { Metadata } from "next";
import Link from "next/link";
import { getSections } from "@/lib/kbli-data";
import { KBLIBreadcrumb } from "@/components/kbli/KBLIBreadcrumb";
import { KBLISectorBrowser } from "@/components/kbli/KBLISectorBrowser";
import { KBLIBreadcrumbJsonLd } from "@/components/kbli/KBLIStructuredData";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

const SECTORS_TITLE = "KBLI 2025 Sectors — Browse All Business Categories";
const SECTORS_DESCRIPTION =
  "Browse all 22 KBLI 2025 business sectors. Indonesia's complete business classification system with PMA rules and licensing requirements.";

export const metadata: Metadata = {
  title: SECTORS_TITLE,
  description: SECTORS_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/kbli/sectors",
  },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    url: "https://balizero.com/kbli/sectors",
    title: `${SECTORS_TITLE} | Bali Zero`,
    description: SECTORS_DESCRIPTION,
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "KBLI 2025 Sectors — Bali Zero",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: `${SECTORS_TITLE} | Bali Zero`,
    description: SECTORS_DESCRIPTION,
    images: ["/static/og-image.jpg"],
  },
};

export default function SectorsPage() {
  const sections = getSections().filter((s) => s.codeCount > 0);
  const collectionJsonLd = {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    name: SECTORS_TITLE,
    description: SECTORS_DESCRIPTION,
    url: "https://balizero.com/kbli/sectors",
    mainEntity: {
      "@type": "ItemList",
      numberOfItems: sections.length,
      itemListElement: sections.map((section, idx) => ({
        "@type": "ListItem",
        position: idx + 1,
        name: `Section ${section.id}: ${section.nameEn}`,
        url: `https://balizero.com/kbli/sectors/${section.id}`,
      })),
    },
  };

  return (
    <div className="space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(collectionJsonLd) }}
      />
      <KBLIBreadcrumbJsonLd
        items={[
          { name: "KBLI Navigator", url: "https://balizero.com/kbli" },
          { name: "Sectors", url: "https://balizero.com/kbli/sectors" },
        ]}
      />
      <KBLIBreadcrumb
        items={[
          { label: "KBLI Navigator", href: "/kbli" },
          { label: "Sectors" },
        ]}
      />
      <div>
        <h1 className="text-3xl font-black tracking-tight text-[var(--foreground)] sm:text-4xl">
          KBLI 2025 Sectors
        </h1>
        <p className="mt-3 text-lg text-[var(--foreground-secondary)]">
          Indonesia&apos;s business classification system organized into{" "}
          {sections.length} economic sectors. Filter all codes by foreign
          ownership rules in the{" "}
          <Link
            href="/kbli/foreign-ownership-index"
            className="underline decoration-current underline-offset-4 hover:opacity-80"
          >
            KBLI 2025 Foreign Ownership Index
          </Link>{" "}
          or review our{" "}
          <Link
            href="/services/company"
            className="underline decoration-current underline-offset-4 hover:opacity-80"
          >
            PT PMA Company Setup Service
          </Link>
          .
        </p>
      </div>
      <KBLISectorBrowser sections={sections} />
    </div>
  );
}
