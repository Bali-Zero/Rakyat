import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  getSections,
  getCodesBySection,
  getSectionMeta,
} from "@/lib/kbli-data";
import { KBLIBreadcrumb } from "@/components/kbli/KBLIBreadcrumb";
import { KBLICard } from "@/components/kbli/KBLICard";
import { KBLIBreadcrumbJsonLd } from "@/components/kbli/KBLIStructuredData";
import { LivingLoop } from "@/components/living/LivingLoop";
import { kbliSectionLoop } from "@/lib/living/manifest";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

export async function generateStaticParams() {
  return getSections()
    .filter((s) => s.codeCount > 0)
    .map((s) => ({ id: s.id }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const meta = getSectionMeta(id);
  if (!meta) return { title: "Sector Not Found" };

  const codes = getCodesBySection(id);
  const sectionId = id.toUpperCase();
  const title = `Section ${sectionId}: ${meta.nameEn} — KBLI 2025 Navigator`;
  const description = `Browse ${codes.length} KBLI 2025 codes in Section ${sectionId} (${meta.nameEn}). ${meta.description}. PMA rules, licensing & risk levels.`;
  const canonicalUrl = `https://balizero.com/kbli/sectors/${sectionId}`;

  return {
    title,
    description,
    openGraph: {
      title: `${title} | Bali Zero`,
      description,
      type: "website",
      siteName: "Bali Zero",
      url: canonicalUrl,
      images: [
        {
          url: "/static/og-image.jpg",
          width: 1024,
          height: 1024,
          alt: `KBLI 2025 Section ${sectionId}: ${meta.nameEn} — Bali Zero`,
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      creator: "@balizero",
      title: `${title} | Bali Zero`,
      description,
      images: ["/static/og-image.jpg"],
    },
    alternates: {
      canonical: canonicalUrl,
    },
  };
}

export default async function SectorDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const meta = getSectionMeta(id);
  if (!meta) notFound();

  const codes = getCodesBySection(id);
  if (codes.length === 0) notFound();

  // The section's cinemagraph (Linea 7): the single moving peak of this page.
  // Sections not filmed yet keep today's header untouched.
  const loop = kbliSectionLoop(id);
  const sectionId = id.toUpperCase();
  const canonicalUrl = `https://balizero.com/kbli/sectors/${sectionId}`;
  const collectionJsonLd = {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    name: `Section ${sectionId}: ${meta.nameEn} — KBLI 2025`,
    description: `${meta.description} — ${codes.length} KBLI 2025 business codes in Section ${sectionId}.`,
    url: canonicalUrl,
    mainEntity: {
      "@type": "ItemList",
      numberOfItems: codes.length,
      itemListElement: codes.slice(0, 50).map((code, idx) => ({
        "@type": "ListItem",
        position: idx + 1,
        name: `KBLI ${code.code}: ${code.titleEn}`,
        url: `https://balizero.com/kbli/${code.code}`,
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
          {
            name: `Section ${sectionId}`,
            url: canonicalUrl,
          },
        ]}
      />
      <KBLIBreadcrumb
        items={[
          { label: "KBLI Navigator", href: "/kbli" },
          { label: "Sectors", href: "/kbli/sectors" },
          { label: `Section ${sectionId}` },
        ]}
      />

      {loop && (
        <LivingLoop
          asset={loop}
          aspectRatio="21 / 9"
          className="overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--kbli-bg-surface)]"
        />
      )}

      <div>
        <div className="flex items-center gap-3 mb-2">
          <span className="text-4xl">{meta.icon}</span>
          <div>
            <h1 className="text-3xl font-black tracking-tight text-[var(--foreground)] sm:text-4xl">
              {meta.nameEn}
            </h1>
            <p className="text-base text-[var(--foreground-muted)]">
              <span className="mr-1.5 text-xs font-semibold uppercase tracking-wider">
                Official BPS section (Bahasa Indonesia):
              </span>
              <span lang="id">{meta.nameId}</span>
            </p>
          </div>
        </div>
        <p className="mt-3 text-lg text-[var(--foreground-secondary)]">
          {meta.description} — {codes.length} business codes in Section{" "}
          {sectionId}. Compare foreign-ownership caps across all 1,559 codes in
          the{" "}
          <Link
            href="/kbli/foreign-ownership-index"
            className="underline decoration-current underline-offset-4 hover:opacity-80"
          >
            KBLI 2025 Foreign Ownership Index
          </Link>{" "}
          or explore our{" "}
          <Link
            href="/services/company"
            className="underline decoration-current underline-offset-4 hover:opacity-80"
          >
            PT PMA Company Setup Service
          </Link>
          .
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {codes.map((code) => (
          <KBLICard key={code.code} code={code} />
        ))}
      </div>
    </div>
  );
}
